from rest_framework import viewsets, permissions, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from .models import Profil, Skill
from .serializers import ProfilSerializer, SkillSerializer

class SkillViewSet(viewsets.ModelViewSet):
    serializer_class = SkillSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        return Skill.objects.filter(profile__user=self.request.user)
    
    def perform_create(self, serializer):
        # Récupérer ou créer le profil de l'utilisateur
        profile, created = Profil.objects.get_or_create(user=self.request.user)
        serializer.save(profile=profile)

class ProfilViewSet(viewsets.ModelViewSet):
    serializer_class = ProfilSerializer
    queryset = Profil.objects.select_related('user').prefetch_related('skills').all()
    permission_classes = [permissions.AllowAny]  # Changed to allow public viewing
    filter_backends = [filters.SearchFilter]
    search_fields = ['user__username', 'user__full_name', 'user__profession', 'user__speciality', 'user__country', 'user__city', 'bio', 'location']

    def get_queryset(self):
        queryset = super().get_queryset()
        user_id = self.request.query_params.get('user')
        if user_id:
            queryset = queryset.filter(user_id=user_id)
        return queryset

    def get_object(self):
        pk = self.kwargs.get('pk')
        try:
            return super().get_object()
        except Exception:
            profil = Profil.objects.filter(user_id=pk).first()
            if profil:
                return profil
            from django.contrib.auth import get_user_model
            User = get_user_model()
            target_user = User.objects.filter(id=pk).first()
            if target_user:
                profil, _ = Profil.objects.get_or_create(user=target_user)
                return profil
            from rest_framework.exceptions import NotFound
            raise NotFound("Profil non trouvé")

    def get_permissions(self):
        if self.action in ['update', 'partial_update', 'destroy', 'me']:
            return [permissions.IsAuthenticated()]
        return [permissions.AllowAny()]

    @action(detail=False, methods=['get', 'patch', 'put'], permission_classes=[permissions.IsAuthenticated])
    def me(self, request):
        """Récupérer ou mettre à jour le profil complet de l'utilisateur connecté"""
        profil, created = Profil.objects.get_or_create(user=request.user)
        
        # Récupérer la profession et spécialité de l'inscription si non renseignées
        needs_save = False
        if not profil.profession and request.user.profession:
            profil.profession = request.user.profession
            needs_save = True
        if not profil.speciality and request.user.speciality:
            profil.speciality = request.user.speciality
            needs_save = True
        if not profil.location:
            parts = [p for p in [request.user.city, request.user.country] if p]
            if parts:
                profil.location = ", ".join(parts)
                needs_save = True
        if needs_save:
            profil.save()

        if request.method in ['PATCH', 'PUT']:
            photo_file = request.FILES.get('photo')
            banner_file = request.FILES.get('banner')
            allowed_exts = ('.jpg', '.jpeg', '.png', '.webp', '.gif')
            allowed_mimes = ('image/jpeg', 'image/png', 'image/webp', 'image/gif')

            if photo_file:
                ext = str(photo_file.name).lower()[str(photo_file.name).rfind('.'):] if '.' in photo_file.name else ''
                content_type = getattr(photo_file, 'content_type', '')
                if ext not in allowed_exts or (content_type and content_type not in allowed_mimes):
                    return Response({"detail": "Format d'image non supporté. Utilisez JPG, PNG ou WEBP."}, status=400)
                try:
                    from API.services.supabase_service import upload_file
                    photo_filename = f"profile_{request.user.id}_{photo_file.name}"
                    upload_result = upload_file(photo_file, photo_filename)
                    if upload_result and "filename" in upload_result:
                        profil.photo = upload_result["filename"]
                        profil.save(update_fields=['photo'])
                except Exception as e:
                    print(f"Erreur upload photo Supabase: {e}")

            if banner_file:
                ext = str(banner_file.name).lower()[str(banner_file.name).rfind('.'):] if '.' in banner_file.name else ''
                content_type = getattr(banner_file, 'content_type', '')
                if ext not in allowed_exts or (content_type and content_type not in allowed_mimes):
                    return Response({"detail": "Format de bannière non supporté. Utilisez JPG, PNG ou WEBP."}, status=400)
                try:
                    from API.services.supabase_service import upload_file
                    banner_filename = f"banner_{request.user.id}_{banner_file.name}"
                    upload_result = upload_file(banner_file, banner_filename)
                    if upload_result and "filename" in upload_result:
                        profil.banner = upload_result["filename"]
                        profil.save(update_fields=['banner'])
                except Exception as e:
                    print(f"Erreur upload banner Supabase: {e}")
            
            # Mise à jour de la profession (avec synchro CustomUser)
            if 'profession' in request.data:
                prof = request.data.get('profession')
                profil.profession = prof
                profil.save(update_fields=['profession'])
                if hasattr(request.user, 'can_update_profession') and request.user.can_update_profession():
                    request.user.profession = prof
                    request.user.last_profession_update = timezone.now()
                    request.user.save(update_fields=['profession', 'last_profession_update'])

            if 'speciality' in request.data:
                spec = request.data.get('speciality')
                profil.speciality = spec
                profil.save(update_fields=['speciality'])
                request.user.speciality = spec
                request.user.save(update_fields=['speciality'])

            if 'location' in request.data:
                profil.location = request.data.get('location')
                profil.save(update_fields=['location'])

            if 'bio' in request.data:
                profil.bio = request.data.get('bio')
                profil.save(update_fields=['bio'])

            if 'website' in request.data:
                profil.website = request.data.get('website')
                profil.save(update_fields=['website'])

            # Mise à jour du username (avec contrôle de 30 jours via can_update_name)
            if 'username' in request.data:
                raw_u = str(request.data.get('username', '')).strip()
                clean_u = raw_u.lstrip('@')
                current_clean = (request.user.username or '').lstrip('@')
                if clean_u and clean_u != current_clean:
                    if hasattr(request.user, 'can_update_name') and not request.user.can_update_name():
                        return Response({"detail": "Vous pouvez modifier votre nom d'utilisateur seulement une fois tous les 30 jours."}, status=400)
                    from django.contrib.auth import get_user_model
                    User = get_user_model()
                    if User.objects.filter(username__iexact=f"@{clean_u}").exclude(id=request.user.id).exists() or User.objects.filter(username__iexact=clean_u).exclude(id=request.user.id).exists():
                        return Response({"detail": "Ce nom d'utilisateur est déjà utilisé par un autre membre."}, status=400)
                    request.user.username = f"@{clean_u}"
                    request.user.last_name_update = timezone.now()
                    request.user.save(update_fields=['username', 'last_name_update'])

            if 'who_can_contact' in request.data:
                wcc = request.data.get('who_can_contact')
                if wcc in ['everyone', 'followers', 'verified_pro', 'nobody']:
                    profil.who_can_contact = wcc
                    profil.save(update_fields=['who_can_contact'])

            if 'is_online_visible' in request.data:
                profil.is_online_visible = bool(request.data.get('is_online_visible'))
                profil.save(update_fields=['is_online_visible'])

            if 'profile_visibility' in request.data:
                pv = request.data.get('profile_visibility')
                if pv in ['public', 'members', 'private']:
                    profil.profile_visibility = pv
                    profil.save(update_fields=['profile_visibility'])

            if 'two_factor_enabled' in request.data:
                profil.two_factor_enabled = bool(request.data.get('two_factor_enabled'))
                profil.save(update_fields=['two_factor_enabled'])

            if 'notif_email' in request.data:
                profil.notif_email = bool(request.data.get('notif_email'))
                profil.save(update_fields=['notif_email'])

            if 'notif_push' in request.data:
                profil.notif_push = bool(request.data.get('notif_push'))
                profil.save(update_fields=['notif_push'])

            if 'notif_in_app' in request.data:
                profil.notif_in_app = bool(request.data.get('notif_in_app'))
                profil.save(update_fields=['notif_in_app'])

            if 'notif_frequency' in request.data:
                nfreq = request.data.get('notif_frequency')
                if nfreq in ['immediate', 'daily', 'weekly']:
                    profil.notif_frequency = nfreq
                    profil.save(update_fields=['notif_frequency'])

            if 'language' in request.data:
                lang = request.data.get('language')
                if lang:
                    profil.language = lang
                    profil.save(update_fields=['language'])

            if 'timezone' in request.data:
                tz = request.data.get('timezone')
                if tz:
                    profil.timezone = tz
                    profil.save(update_fields=['timezone'])

            profil.refresh_from_db()

        serializer = self.get_serializer(profil, context={'request': request})
        return Response(serializer.data)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
        # Synchroniser la profession depuis CustomUser vers Profil lors de la création
        if self.request.user.profession:
            serializer.instance.profession = self.request.user.profession
            serializer.instance.save()

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        
        # Vérifier que l'utilisateur a le droit de modifier ce profil
        if instance.user != request.user:
            return Response({'detail': 'Permission denied'}, status=403)
        
        # Gérer l'upload de fichiers vers Supabase AVANT toute autre opération
        photo_file = request.FILES.get('photo')
        banner_file = request.FILES.get('banner')
        
        print(f'Files in request.FILES: {list(request.FILES.keys())}')
        print(f'Photo file: {photo_file}')
        print(f'Banner file: {banner_file}')
        
        if photo_file:
            from API.services.supabase_service import upload_file
            photo_filename = f"profile_{request.user.id}_{photo_file.name}"
            print(f'Uploading photo: {photo_filename}')
            upload_result = upload_file(photo_file, photo_filename)
            print(f'Photo upload result: {upload_result}')
            instance.photo = upload_result["filename"]
        
        if banner_file:
            from API.services.supabase_service import upload_file
            banner_filename = f"banner_{request.user.id}_{banner_file.name}"
            print(f'Uploading banner: {banner_filename}')
            upload_result = upload_file(banner_file, banner_filename)
            print(f'Banner upload result: {upload_result}')
            instance.banner = upload_result["filename"]
        
        # Supprimer les fichiers de request.FILES pour éviter pickle error
        if 'photo' in request.FILES:
            del request.FILES['photo']
        if 'banner' in request.FILES:
            del request.FILES['banner']
        
        # Synchroniser la profession entre CustomUser et Profil
        if 'profession' in request.data:
            profession = request.data['profession']
            # Mettre à jour CustomUser avec restriction de 30 jours
            if hasattr(request.user, 'can_update_profession') and request.user.can_update_profession():
                request.user.profession = profession
                request.user.last_profession_update = timezone.now()
                request.user.save()
            # Mettre à jour Profil (sans restriction)
            instance.profession = profession
        
        # Créer une copie de request.data sans les fichiers
        from django.http import QueryDict
        data_copy = QueryDict(mutable=True)
        for key, value in request.data.items():
            if key not in ['photo', 'banner']:
                data_copy[key] = value
        
        # Mettre à jour les autres champs (sans les fichiers)
        serializer = self.get_serializer(instance, data=data_copy, partial=partial, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        
        # Sauvegarder le profil avec les noms de fichiers Supabase
        instance.save()
        print(f'Profile saved with photo: {instance.photo}, banner: {instance.banner}')
        
        # Sérialiser l'instance mise à jour pour la réponse
        response_serializer = self.get_serializer(instance, context={'request': request})
        response_data = response_serializer.data
        print(f'Response data: {response_data}')
        return Response(response_data)
