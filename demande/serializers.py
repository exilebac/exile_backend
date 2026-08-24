from django.contrib.auth import get_user_model
from rest_framework import serializers
from .models import Demande

User = get_user_model()


class DemandeSerializer(serializers.ModelSerializer):
    sender = serializers.SerializerMethodField()
    receiver = serializers.SerializerMethodField()
    sender_id = serializers.IntegerField(source='sender.id', read_only=True)
    receiver_id = serializers.IntegerField(source='receiver.id', read_only=True)
    receiver_username = serializers.CharField(write_only=True, required=True)

    def get_sender(self, obj):
        return {
            'id': obj.sender.id,
            'username': obj.sender.username,
            'full_name': obj.sender.full_name
        }

    def get_receiver(self, obj):
        return {
            'id': obj.receiver.id,
            'username': obj.receiver.username,
            'full_name': obj.receiver.full_name
        }

    class Meta:
        model = Demande
        fields = ['id', 'sender', 'receiver', 'sender_id', 'receiver_id', 'receiver_username', 'message', 'status', 'created_at']
        extra_kwargs = {
            'sender': {'read_only': True},
            'receiver': {'read_only': True}
        }

    def create(self, validated_data):
        receiver_username = validated_data.pop('receiver_username')
        sender = self.context['request'].user

        try:
            receiver = User.objects.get(username=receiver_username)
        except User.DoesNotExist:
            raise serializers.ValidationError({'receiver_username': 'Utilisateur non trouvé'})

        if sender == receiver:
            raise serializers.ValidationError({'receiver_username': 'Vous ne pouvez pas envoyer de demande à vous-même'})

        demande = Demande.objects.create(
            sender=sender,
            receiver=receiver,
            message=validated_data['message'],
            status='envoye'
        )
        return demande
